"""Chat route — RAG pipeline."""

from __future__ import annotations

import structlog
from fastapi import APIRouter

from backend.config import loader
from backend.exceptions import (
    AnalyticsException,
    AppException,
    OpenAIServiceException,
    SearchServiceException,
)
from backend.models import ChatRequest, ChatResponse, Source
from backend.services.analytics_service import AnalyticsService
from backend.services.chat_service import ChatService
from backend.services.embedding_service import EmbeddingService
from backend.services.indexing_service import IndexingService
from backend.services.vision_service import VisionService

logger = structlog.get_logger(__name__)
router = APIRouter()

# Services will be injected at startup
_embedding: EmbeddingService = None
_indexing: IndexingService = None
_chat: ChatService = None
_vision: VisionService = None
_analytics: AnalyticsService = None


def init_services(embedding: EmbeddingService, indexing: IndexingService,
                  chat: ChatService, vision: VisionService,
                  analytics: AnalyticsService):
    global _embedding, _indexing, _chat, _vision, _analytics
    _embedding = embedding
    _indexing = indexing
    _chat = chat
    _vision = vision
    _analytics = analytics


@router.post("/{team}/chat")
async def chat(team: str, body: ChatRequest):
    """Main RAG chat endpoint."""
    try:
        loader.validate_team(team)
        config = loader.get_config()
        user_name = body.user_name or "there"

        # Record session activity — non-fatal
        try:
            _analytics.record_session_activity(team, body.session_id, user_name)
        except Exception as e:
            logger.warning("analytics_session_failed", team=team,
                           error=str(e))

        # Process image if present — non-fatal
        query = body.query
        if body.image_data and body.image_type:
            try:
                query = _vision.analyse_chat_image(
                    body.image_data, body.image_type, query)
            except Exception as e:
                logger.warning("vision_chat_failed", team=team, error=str(e))
                # Continue with original query

        # Embed query
        try:
            embedding = _embedding.embed(query)
        except OpenAIServiceException:
            logger.error("chat_embedding_failed", team=team)
            return ChatResponse(
                answer=f"I couldn't process your question right now. Please try again.",
                sources=[],
                followups=[],
                show_sources=False)

        # Search
        try:
            max_results = config["features"]["max_results_per_query"]
            # Check team-specific max results
            team_max = loader.get_team_secret(team, "max-results")
            if team_max:
                try:
                    max_results = int(team_max)
                except ValueError:
                    pass

            results = _indexing.search(team, query, embedding, top=max_results)
        except SearchServiceException:
            logger.error("chat_search_failed", team=team)
            return ChatResponse(
                answer=f"I'm having trouble searching our documents right now, {user_name}! "
                       f"Please try again in a moment.",
                sources=[],
                followups=[],
                show_sources=False)

        # Build sources
        show_sources_str = loader.get_team_secret(team, "show-sources")
        show_sources = show_sources_str != "false" if show_sources_str else True

        sources = [
            Source(
                filename=r["source"],
                excerpt=r["content"][:200],
                score=r.get("score", 0.0),
            )
            for r in results
        ]

        # Generate response
        try:
            history_turns = config["features"]["conversation_history_turns"]
            history = [msg.model_dump() for msg in body.history[-history_turns:]]

            answer, followups = _chat.generate_response(
                query=query,
                context_chunks=results,
                user_name=user_name,
                history=history,
                system_prompt_template=config["response"]["system_prompt_template"],
                followups_count=config["features"]["suggested_followups_count"],
                temperature=config["response"]["temperature"],
                max_tokens=config["response"]["max_tokens"],
            )
        except OpenAIServiceException:
            logger.error("chat_llm_failed", team=team)
            return ChatResponse(
                answer=f"I'm having a little trouble thinking right now, {user_name}! "
                       f"Please try your question again in a moment.",
                sources=[],
                followups=[],
                show_sources=False)

        # Record query for top searches — non-fatal
        try:
            _analytics.record_query_search(team, body.query)
        except Exception as e:
            logger.warning("top_search_record_failed", team=team,
                           error=str(e))

        return ChatResponse(
            answer=answer,
            sources=sources if show_sources else [],
            followups=followups,
            show_sources=show_sources)

    except AppException:
        raise
    except Exception as e:
        logger.error("chat_unexpected", team=team, error=str(e),
                     exc_info=True)
        raise AppException(
            message="Something went wrong while processing your request. "
                    "Please try again. If the problem persists, contact your administrator.",
            status_code=500)
