"""Chat service — orchestrates RAG pipeline: embed query → search → generate."""

from __future__ import annotations

import json
import os
import re
import structlog
from openai import AzureOpenAI, OpenAI, APIError, APIConnectionError, RateLimitError, APITimeoutError

from backend.exceptions import OpenAIServiceException

logger = structlog.get_logger(__name__)


class ChatService:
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

    def generate_response(
        self,
        query: str,
        context_chunks: list[dict],
        user_name: str,
        history: list[dict],
        system_prompt_template: str,
        followups_count: int = 3,
        temperature: float = 0.3,
        max_tokens: int = 1200,
    ) -> tuple[str, list[str]]:
        """Generate a chat response with follow-up questions.

        Returns (answer_text, list_of_followup_questions).
        """
        try:
            # Build context from retrieved chunks
            context_text = "\n\n---\n\n".join(
                f"Source: {c['source']}\n{c['content']}" for c in context_chunks
            ) if context_chunks else "No relevant documents found."

            system_prompt = system_prompt_template.format(
                user_name=user_name,
                followups_count=followups_count,
            )

            messages = [{"role": "system", "content": system_prompt}]

            # Add conversation history (limited)
            for msg in history:
                messages.append({
                    "role": msg.get("role", "user"),
                    "content": msg.get("content", ""),
                })

            # Add current query with context
            user_message = (
                f"Context from team documents:\n{context_text}\n\n"
                f"Question: {query}"
            )
            messages.append({"role": "user", "content": user_message})

            response = self._client.chat.completions.create(
                model=self._model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )

            full_text = response.choices[0].message.content or ""

            # Parse follow-ups from response
            answer, followups = self._parse_followups(full_text)

            return answer, followups

        except RateLimitError as e:
            logger.error("chat_rate_limit", error=str(e))
            raise OpenAIServiceException("chat — rate limited")
        except APIConnectionError as e:
            logger.error("chat_connection_error", error=str(e))
            raise OpenAIServiceException("chat — connection")
        except APITimeoutError as e:
            logger.error("chat_timeout", error=str(e))
            raise OpenAIServiceException("chat — timeout")
        except APIError as e:
            logger.error("chat_api_error", error=str(e))
            raise OpenAIServiceException("chat")
        except OpenAIServiceException:
            raise
        except Exception as e:
            logger.error("chat_unexpected", error=str(e), exc_info=True)
            raise OpenAIServiceException("chat — unexpected")

    def _parse_followups(self, text: str) -> tuple[str, list[str]]:
        """Extract follow-up questions from the response text."""
        followups = []
        answer = text

        # Try to parse ```followups [...] ``` block
        pattern = r"```followups\s*(\[.*?\])\s*```"
        match = re.search(pattern, text, re.DOTALL)
        if match:
            try:
                followups = json.loads(match.group(1))
                answer = text[:match.start()].rstrip()
            except (json.JSONDecodeError, ValueError):
                logger.debug("followups_parse_failed", raw=match.group(1))
                followups = []

        # Fallback: try numbered list at the end
        if not followups:
            lines = text.strip().split("\n")
            potential = []
            for line in reversed(lines):
                stripped = line.strip()
                if re.match(r"^\d+[\.\)]\s+.+\?$", stripped):
                    q = re.sub(r"^\d+[\.\)]\s+", "", stripped)
                    potential.insert(0, q)
                elif potential:
                    break
            if len(potential) >= 2:
                followups = potential
                # Remove those lines from answer
                answer_lines = lines[:len(lines) - len(potential)]
                answer = "\n".join(answer_lines).rstrip()

        return answer, followups
