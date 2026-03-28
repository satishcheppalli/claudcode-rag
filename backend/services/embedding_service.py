"""Azure OpenAI embedding service."""

from __future__ import annotations

import os
import structlog
from openai import AzureOpenAI, OpenAI, APIError, APIConnectionError, RateLimitError, APITimeoutError

from backend.exceptions import OpenAIServiceException

logger = structlog.get_logger(__name__)


class EmbeddingService:
    def __init__(self, endpoint: str, api_key: str, model: str, api_version: str):
        if os.environ.get("LOCAL_DEV") == "true":
            self._client = OpenAI(api_key=api_key)
        else:
            self._client = AzureOpenAI(
                azure_endpoint=endpoint,
                api_key=api_key,
                api_version=api_version,
            )
        self._model = model

    def embed(self, text: str) -> list[float]:
        """Generate embedding for a single text."""
        try:
            response = self._client.embeddings.create(
                input=[text],
                model=self._model,
            )
            return response.data[0].embedding
        except RateLimitError as e:
            logger.error("embedding_rate_limit", error=str(e))
            raise OpenAIServiceException("embedding — rate limited")
        except APIConnectionError as e:
            logger.error("embedding_connection_error", error=str(e))
            raise OpenAIServiceException("embedding — connection")
        except APITimeoutError as e:
            logger.error("embedding_timeout", error=str(e))
            raise OpenAIServiceException("embedding — timeout")
        except APIError as e:
            logger.error("embedding_api_error", error=str(e))
            raise OpenAIServiceException("embedding")
        except Exception as e:
            logger.error("embedding_unexpected", error=str(e), exc_info=True)
            raise OpenAIServiceException("embedding — unexpected")

    def embed_chunks(self, texts: list[str]) -> list[list[float]]:
        """Generate embeddings for multiple texts in batch."""
        try:
            response = self._client.embeddings.create(
                input=texts,
                model=self._model,
            )
            return [item.embedding for item in sorted(response.data, key=lambda x: x.index)]
        except RateLimitError as e:
            logger.error("batch_embedding_rate_limit", count=len(texts), error=str(e))
            raise OpenAIServiceException("batch embedding — rate limited")
        except APIConnectionError as e:
            logger.error("batch_embedding_connection_error", count=len(texts), error=str(e))
            raise OpenAIServiceException("batch embedding — connection")
        except APITimeoutError as e:
            logger.error("batch_embedding_timeout", count=len(texts), error=str(e))
            raise OpenAIServiceException("batch embedding — timeout")
        except APIError as e:
            logger.error("batch_embedding_api_error", count=len(texts), error=str(e))
            raise OpenAIServiceException("batch embedding")
        except Exception as e:
            logger.error("batch_embedding_unexpected", count=len(texts), error=str(e), exc_info=True)
            raise OpenAIServiceException("batch embedding — unexpected")
