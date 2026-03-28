"""Azure OpenAI vision service for image description."""

from __future__ import annotations

import base64
import os
import structlog
from openai import AzureOpenAI, OpenAI, APIError, APIConnectionError, RateLimitError, APITimeoutError

from backend.exceptions import OpenAIServiceException

logger = structlog.get_logger(__name__)


class VisionService:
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

    def describe_image(self, image_bytes: bytes, filename: str,
                       mime_type: str = "image/png") -> str:
        """Describe an image for indexing. Returns fallback on failure — never raises."""
        try:
            b64 = base64.b64encode(image_bytes).decode("utf-8")
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an image analyst. Describe the content of "
                                   "this image in detail for document search indexing. "
                                   "Include any text, diagrams, charts, or visual elements."
                    },
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{b64}",
                                    "detail": "high"
                                }
                            }
                        ]
                    }
                ],
                max_tokens=500,
                temperature=0.2,
            )
            description = response.choices[0].message.content
            logger.info("image_described", filename=filename,
                        length=len(description))
            return description
        except Exception as e:
            logger.warning("image_description_failed", filename=filename,
                           error_type=type(e).__name__, error=str(e))
            return (f"[Image: {filename} — description unavailable due to a "
                    f"temporary service issue. The file has been stored.]")

    def analyse_chat_image(self, image_data: str, image_type: str,
                           query: str) -> str:
        """Analyse an image sent in chat. Returns original query on failure — never raises."""
        try:
            response = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are analysing an image that the user has shared "
                                   "in a chat conversation. Describe what you see and "
                                   "relate it to the user's question."
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": query},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{image_type};base64,{image_data}",
                                    "detail": "high"
                                }
                            }
                        ]
                    }
                ],
                max_tokens=500,
                temperature=0.3,
            )
            enhanced_query = response.choices[0].message.content
            logger.info("chat_image_analysed", query_length=len(query),
                        enhanced_length=len(enhanced_query))
            return f"{query}\n\n[Image context: {enhanced_query}]"
        except Exception as e:
            logger.warning("chat_image_analysis_failed",
                           error_type=type(e).__name__, error=str(e))
            return query
